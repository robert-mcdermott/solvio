import json
import re
import uuid
from typing import Literal

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from pydantic import BaseModel, Field
from pydantic import ValidationError as InputError

from .catalog import routes
from .models import Bookmark, Conversation, Turn
from .sources import TOOLS


def error(message, status=400):
    return JsonResponse({"error": message}, status=status)


def body(request):
    try:
        data = json.loads(request.body)
        return data if isinstance(data, dict) else {}
    except (ValueError, UnicodeError):
        return {}


def limited(request, name, limit):
    key = f"attempts:{name}:{request.META.get('REMOTE_ADDR')}"
    try:
        return cache.incr(key) > limit
    except ValueError:
        cache.add(key, 1, 60)
        return False


def is_guest(user):
    return user.is_authenticated and user.username.startswith("guest-")


def identity(user):
    return {
        "name": user.username if user.is_authenticated and not is_guest(user) else "",
        "guest": is_guest(user),
        "guests": settings.GUESTS,
        "signups": settings.SIGNUPS,
        "provider": settings.PROVIDER,
        "model": settings.MODEL,
        "cloud": routes()["default"].cloud,
        "cloudOnly": settings.CLOUD_ONLY,
        "models": [r.public() for r in routes().values()],
        "tools": [{"name": t.name, "description": t.description} for t in TOOLS.values()],
    }


def owned(request):
    if not request.user.is_authenticated or (is_guest(request.user) and not settings.GUESTS):
        return Conversation.objects.none()
    return Conversation.objects.filter(owner=request.user)


@require_GET
@ensure_csrf_cookie
def workspace(request):
    saved = []
    if request.user.is_authenticated and (settings.GUESTS or not is_guest(request.user)):
        saved = list(Bookmark.objects.filter(owner=request.user).values_list("source", flat=True))
    return JsonResponse(
        {
            **identity(request.user),
            "threads": list(owned(request).values("id", "title", "updated")),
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
            User.objects.filter(pk=guest_id, username__startswith="guest-").delete()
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
            User.objects.filter(pk=request.user.pk, username__startswith="guest-").delete()
    else:
        return error("This action is disabled.", 403)
    login(request, user)
    return JsonResponse(identity(user))


@require_http_methods(["GET", "PATCH", "DELETE"])
def conversation(request, pk):
    thread = get_object_or_404(owned(request), pk=pk)
    if request.method == "DELETE":
        thread.delete()
        return JsonResponse({"ok": True})
    if request.method == "PATCH":
        title = body(request).get("title")
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 120:
            return error("Use a title of up to 120 characters.")
        thread.title = title.strip()
        thread.save()
        return JsonResponse({"title": thread.title})
    return JsonResponse(
        {
            "turns": list(
                thread.turns.values(
                    *[f.attname for f in Turn._meta.fields if f.name != "route_fingerprint"]
                )
            )
        },
        headers={"Cache-Control": "no-store"},
    )


@require_POST
def bookmark(request):
    data = body(request)
    if not request.user.is_authenticated:
        return error("Please sign in.", 401)
    if not isinstance(data.get("key"), str):
        return error("Invalid source.")
    if data.get("remove") is True:
        Bookmark.objects.filter(owner=request.user, key=data.get("key")).delete()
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
            owner=request.user, key=source["key"], defaults={"source": source}
        )
    return JsonResponse({"ok": True})


class Attachment(BaseModel):
    name: str = Field(min_length=1, max_length=160, pattern=r"(?i)^.+\.(txt|md|csv|tsv|pdf)$")
    text: str = Field(min_length=1, max_length=40000)


class Question(BaseModel):
    model_config = {"extra": "forbid"}
    question: str = Field(min_length=1, max_length=6000)
    route: str = "default"
    reasoning: str = "default"
    tools: list[str] = Field(default_factory=list, max_length=5)
    thread: uuid.UUID | None = None
    mode: Literal["research", "deep", "papers", "trials", "chat"] = "research"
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
    if data.tools and (
        data.mode not in ("research", "deep")
        or not set(data.tools) <= TOOLS.keys()
        or len(data.tools) != len(set(data.tools))
    ):
        return error("Choose up to five different research sources.")
    if not request.user.is_authenticated:
        if not settings.GUESTS or data.thread:
            return error("Please sign in to continue.", 401)
        user = User.objects.create_user(username=f"guest-{uuid.uuid4().hex}")
        login(request, user)
    if is_guest(request.user) and not settings.GUESTS:
        return error("Please sign in to continue.", 401)
    try:
        with transaction.atomic():
            if data.thread:
                thread = get_object_or_404(owned(request).select_for_update(), pk=data.thread)
                thread.save(update_fields=["updated"])
            else:
                title = " ".join(data.question.split())
                thread = Conversation.objects.create(
                    owner=request.user, title=title[:72] + ("…" if len(title) > 72 else "")
                )
            turn = Turn.objects.create(
                thread=thread,
                question=data.question.strip(),
                attachment=data.attachment.model_dump() if data.attachment else None,
                mode=data.mode,
                provider=target.provider,
                model=target.model,
                route=target.id,
                route_fingerprint=target.fingerprint,
                reasoning=data.reasoning,
                tools=data.tools,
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
        },
        status=202,
    )


@require_POST
def stop(request, pk):
    turn = get_object_or_404(Turn, pk=pk, thread__in=owned(request))
    Turn.objects.filter(pk=turn.pk, status="running").update(
        status="stopped", notice="Generation stopped."
    )
    return JsonResponse({"ok": True})
