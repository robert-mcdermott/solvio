"""Registered lab workspaces, membership management and usage policy."""

from hashlib import sha256
from uuid import UUID

from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from . import datasets, nfcore, pipeline_policy
from .access import body, error, is_guest, limited, scope, writable
from .accounting import today_by_model
from .audit import record
from .budget import BudgetDenied, admit, configure, describe_budget
from .catalog import reviewer_route, routes
from .db_scope import bind_workspace
from .models import Lab, Membership, Project, Turn
from .retention import change_retention
from .search_policy import enabled_services, public_tools, search_access, signature


def usage(lab):
    return lab.usage_count if lab.usage_day == timezone.now().date() else 0


def reserve_request(lab, route, *, holds=None, stage=None, reviewer=None):
    """Caller holds the lab row lock until the request and event commit."""
    if not lab:
        return None
    today = timezone.now().date()
    used = lab.usage_count if lab.usage_day == today else 0
    if lab.daily_limit is not None and used >= lab.daily_limit:
        return error("The lab has reached its daily request limit. It resets at midnight UTC.", 429)
    try:
        if reviewer is not None and reviewer != route:
            admit(lab.pk, reviewer, reserve=False)
        ticket = admit(lab.pk, route, reserve=holds is not None)
        if holds is not None:
            holds[stage] = ticket
    except BudgetDenied as exc:
        return error(str(exc), 429)
    lab.usage_day, lab.usage_count = today, used + 1
    lab.save(update_fields=["usage_day", "usage_count"])
    return None


def change_search_policy(lab, actor, data):
    if data.get("searchVersion") != signature():
        return error("Search services changed. Reopen lab settings to review them.", 409)
    limit = data.get("dailyLimit")
    if "dailyLimit" not in data or (
        limit is not None and (type(limit) is not int or not 0 <= limit <= 1000000)
    ):
        return error("Use a whole number from 0 to 1,000,000 or leave the daily limit blank.")
    names = data.get("tools")
    if data.get("access") == "inherit" and names == []:
        policy = None
    elif (
        data.get("access") == "selected"
        and isinstance(names, list)
        and all(isinstance(name, str) and name in settings.SEARCH_SERVICES for name in names)
        and len(set(names)) == len(names)
    ):
        policy = {name: settings.SEARCH_SERVICES[name] for name in names}
    else:
        return error("Choose enabled sources once each or inherit the server settings.")
    if "reviewTools" not in data and any(
        isinstance(rule, dict) for rule in (lab.search_policy or {}).values()
    ):
        return error("Reload lab settings to review the required search approvals.", 409)
    review = data.get("reviewTools", [])
    if (
        not isinstance(review, list)
        or not all(isinstance(name, str) and name in names for name in review)
        or len(set(review)) != len(review)
    ):
        return error("Require review only for selected sources, once per source.")
    for name in review:
        policy[name] = {"review": settings.SEARCH_SERVICES[name]}
    if policy != lab.search_policy:
        # The restricted PostgreSQL profile also stops other members' private runs.
        Turn.objects.filter(thread__lab=lab, status__in=["running", "awaiting"]).exclude(
            mode__in=("chat", "collection")
        ).update(status="stopped", notice="Lab search permissions changed.")
    lab.search_policy, lab.daily_limit = policy, limit
    record(
        lab,
        actor,
        "Search and usage policy updated",
        sources=None if policy is None else enabled_services(lab),
        dailyLimit=limit,
        **({"reviewTools": sorted(review)} if review else {}),
    )
    return None


def describe(lab):
    return {
        "id": lab.pk,
        "name": lab.name,
        "role": lab.role,
        "revision": lab.revision,
        "retentionDays": lab.retention_days,
        "chatHold": lab.chat_hold,
        "retentionScheduled": lab.retention_scheduled,
    }


PROJECT_READ = "Project data served"
PROJECT_EXPORT = "Project export prepared"
EVENT_FIELDS = ("id", "action", "actor", "created", "detail")
PAGE_SIZE = 50


@require_GET
@transaction.atomic
def activity(request):
    lab = scope(request)
    if not lab or lab.role != "owner":
        raise Http404
    bind_workspace(request.user.pk, lab.pk)
    events = lab.events.all()
    params = request.GET
    if set(params) - {"kind", "before", "project"} or any(
        len(params.getlist(k)) != 1 for k in params
    ):
        return error("Check the activity filters.")
    kind = params.get("kind", "all")
    if kind == "access":
        events = events.filter(
            Q(action__in=[PROJECT_READ, PROJECT_EXPORT])
            | Q(action="Run queued", detail__has_key="project")
        )
    elif kind == "exports":
        events = events.filter(action=PROJECT_EXPORT)
    elif kind != "all":
        return error("Unknown activity filter.")
    if "project" in params:
        try:
            project = str(UUID(params["project"]))
        except ValueError:
            return error("Choose a valid project.")
        # Keep events discoverable even after the project itself has been deleted.
        events = events.filter(detail__project=project)
    if "before" in params:
        before = params["before"]
        if (
            not before.isascii()
            or not before.isdecimal()
            or len(before) > 19
            or not 0 < int(before) < 2**63
        ):
            return error("Invalid activity cursor.")
        events = events.filter(pk__lt=int(before))
    rows = list(events.order_by("-id").values(*EVENT_FIELDS)[: PAGE_SIZE + 1])
    return JsonResponse(
        {
            "events": rows[:PAGE_SIZE],
            "next": str(rows[PAGE_SIZE - 1]["id"]) if len(rows) > PAGE_SIZE else None,
        },
        headers={"Cache-Control": "no-store"},
    )


def allowed_levels(lab, route):
    if not lab:
        return list(route.levels)
    rule = lab.policy.get(route.id)
    if not rule or rule.get("fingerprint") != route.fingerprint:
        return None
    return [level for level in route.levels if level in rule["levels"]]


def permits(lab, route, reasoning):
    levels = allowed_levels(lab, route)
    return levels is not None and (reasoning == "default" or reasoning in levels)


def permits_reviewer(lab, turn):
    if turn.reviewer is None:
        return True
    route = reviewer_route(turn.reviewer)
    return bool(
        (turn.mode in ("deep", "investigation") or "generated" in turn.plan)
        and route
        and permits(lab, route, turn.reviewer["reasoning"])
    )


def public_routes(lab):
    return [
        dict(route.public(), levels=levels)
        for route in routes().values()
        if (levels := allowed_levels(lab, route)) is not None
    ]


def catalog_version():
    identities = sorted((item.fingerprint, item.levels) for item in routes().values())
    return sha256(repr(identities).encode()).hexdigest()


def policy_for(selection):
    available = routes()
    if not isinstance(selection, dict) or not selection.keys() <= available.keys():
        raise ValueError
    result = {}
    for key, levels in selection.items():
        route = available[key]
        if (
            not isinstance(levels, list)
            or len(levels) > len(route.levels)
            or any(level not in route.levels for level in levels)
            or len(levels) != len(set(levels))
        ):
            raise ValueError
        result[key] = {"fingerprint": route.fingerprint, "levels": levels}
    return result


def new_lab(owner, name):
    """Only the current default destination is approved initially."""
    return Lab.objects.create(owner=owner, name=name, policy=policy_for({"default": []}))


@require_POST
@transaction.atomic
def create_lab(request):
    if not request.user.is_authenticated or is_guest(request.user):
        return error("Register or sign in to create a lab.", 403)
    if limited(request, "create-lab", 5):
        return error("Wait a minute before creating another lab.", 429)
    name = body(request).get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        return error("Use a lab name of up to 80 characters.")
    lab = new_lab(request.user, name.strip())
    lab.role = "owner"
    bind_workspace(request.user.pk, lab.pk)
    record(lab, request.user, "Lab created", policy=lab.policy)
    return JsonResponse(describe(lab), status=201)


def stop_runs(lab, *, user=None):
    active = Turn.objects.filter(status__in=["running", "awaiting"], thread__lab=lab)
    if user:
        active = active.filter(thread__owner=user)
    else:
        available = routes()
        denied = [
            t.id
            for t in active.only(
                "id", "route", "reasoning", "route_fingerprint", "mode", "reviewer"
            )
            if not (route := available.get(t.route))
            or t.route_fingerprint != route.fingerprint
            or not permits(lab, route, t.reasoning)
            or not permits_reviewer(lab, t)
        ]
        active = active.filter(pk__in=denied)
    active.update(status="stopped", notice="Lab access or model policy changed.")


def change_project_access(lab, actor, data):
    try:
        project = UUID(str(data.get("project")))
    except ValueError:
        return error("Choose a lab project.")
    if not Project.objects.filter(lab=lab, pk=project).exists():
        raise Http404
    # Explicitly require a mode so malformed requests cannot open a project.
    names = data.get("members")
    if data.get("visibility") == "lab" and names == []:
        lab.restrictions.filter(project_id=project).delete()
    elif data.get("visibility") == "selected" and isinstance(names, list):
        if not all(isinstance(name, str) for name in names):
            return error("Choose current lab members.")
        members = list(lab.members.filter(user__username__in=names).select_related("user"))
        if len(members) != len(names) or any(not m.user.is_active for m in members):
            return error("Choose active members of this lab once each.")
        restriction, _ = lab.restrictions.get_or_create(project_id=project)
        restriction.members.set(members)
        allowed = [lab.owner_id, *(m.user_id for m in members)]
        affected = Turn.objects.filter(project_origin=project).values("thread_id")
        Turn.objects.filter(
            Q(thread__project_id=project) | Q(thread_id__in=affected),
            status__in=["running", "awaiting"],
            thread__lab=lab,
        ).exclude(thread__owner_id__in=allowed).update(
            status="stopped", notice="Project access changed."
        )
    else:
        return error("Choose a project audience and member list.")
    record(
        lab,
        actor,
        "Project access updated",
        project=str(project),
        visibility=data["visibility"],
        members=sorted(names),
    )
    return None


@require_http_methods(["GET", "PATCH"])
@transaction.atomic
def manage_lab(request):
    lab = scope(request) if request.method == "GET" else writable(request, owner_only=True)
    if not lab:
        raise Http404
    bind_workspace(request.user.pk, lab.pk)
    if request.method == "PATCH":
        data = body(request)
        if data.get("revision") != lab.revision:
            return error("Lab settings changed. Reopen the lab settings and try again.", 409)
        action = data.get("action")
        if action == "policy":
            if data.get("catalogVersion") != catalog_version():
                return error(
                    "The model catalog changed. Reopen settings to review the available models.",
                    409,
                )
            try:
                lab.policy = policy_for(data.get("models"))
            except ValueError:
                return error("Choose available models and reasoning levels.")
            stop_runs(lab)
            record(lab, request.user, "Model policy updated", policy=lab.policy)
        elif action in ("retention", "hold", "schedule"):
            if failure := change_retention(lab, request.user, data):
                return failure
        elif action == "budget":
            if "dailyUsd" not in data or "reserveUsd" not in data:
                return error("Provide both budget fields.")
            try:
                detail = configure(lab, data["dailyUsd"], data["reserveUsd"])
            except ValueError:
                return error(
                    "Use positive USD amounts with up to six decimal places. The reserve cannot exceed the daily allowance."
                )
            record(lab, request.user, "Model budget updated", **detail)
        elif action == "pipeline":
            if failure := pipeline_policy.configure(
                lab, request.user, data, nfcore.lab_review(lab)
            ):
                return failure
        elif action == "datasets":
            if failure := datasets.configure(lab, request.user, data):
                return failure
        elif action == "sources":
            if failure := change_search_policy(lab, request.user, data):
                return failure
        elif action == "project":
            if failure := change_project_access(lab, request.user, data):
                return failure
        elif action in ("member", "remove"):
            if limited(request, "membership", 30):
                return error("Wait a minute before changing more members.", 429)
            name = data.get("username")
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 150:
                return error("Enter the exact username of a registered researcher.")
            user = User.objects.filter(username=name.strip().lower()).first()
            if not user or is_guest(user) or user.pk == lab.owner_id:
                return error("Choose an existing registered account other than the owner.")
            if action == "remove":
                if not lab.members.filter(user=user).delete()[0]:
                    return error("This account is not a member.")
                stop_runs(lab, user=user)
                record(lab, request.user, "Member removed", username=user.username)
            else:
                role = data.get("role")
                if role not in ("reader", "editor") or not user.is_active:
                    return error("Choose an active account and a valid role.")
                Membership.objects.update_or_create(lab=lab, user=user, defaults={"role": role})
                record(lab, request.user, "Membership updated", username=user.username, role=role)
        else:
            return error("Unknown lab action.")
        lab.revision += 1
        lab.save(
            update_fields=[
                "revision",
                "policy",
                "search_policy",
                "dataset_policy",
                "pipeline_policy",
                "daily_limit",
                "retention_days",
                "chat_hold",
                "retention_scheduled",
            ]
        )
    info = describe(lab)
    if lab.role == "owner":
        access = search_access(lab)
        info.update(
            members=[
                {"username": m.user.username, "role": m.role}
                for m in lab.members.select_related("user").order_by("user__username")
            ],
            restrictions={
                str(rule.pk): sorted(m.user.username for m in rule.members.all())
                for rule in lab.restrictions.filter(
                    project_id__in=Project.objects.filter(lab=lab).values("pk")
                ).prefetch_related("members__user")
            },
            pipelineReview=nfcore.lab_review(lab),
            datasetCatalog=datasets.catalog(),
            datasets=datasets.catalog(lab),
            searchVersion=signature(),
            searchCatalog=public_tools(),
            searchAccess="inherit" if lab.search_policy is None else "selected",
            sources=list(access.services),
            reviewTools=sorted(access.review),
            unavailableSources=sorted((lab.search_policy or {}).keys() - access.services.keys()),
            retentionLastRun=lab.retention_last_run,
            dailyLimit=lab.daily_limit,
            usedToday=usage(lab),
            modelUsage=today_by_model(lab),
            budget=describe_budget(lab),
            unpricedRoutes=[
                r.id
                for r in routes().values()
                if r.rates is None and allowed_levels(lab, r) is not None
            ],
            catalogVersion=catalog_version(),
            catalog=[r.public() for r in routes().values()],
            policy={r["id"]: r["levels"] for r in public_routes(lab)},
            events=list(lab.events.values(*EVENT_FIELDS)[:PAGE_SIZE]),
        )
    return JsonResponse(info, headers={"Cache-Control": "no-store"})
