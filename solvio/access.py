import json
import uuid

from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from pydantic import BaseModel, Field

from .models import Conversation, Project


def error(message, status=400):
    return JsonResponse({"error": message}, status=status)


def valid_text(value):
    if isinstance(value, str):
        value.encode()
        return "\0" not in value
    if isinstance(value, list):
        return all(map(valid_text, value))
    if isinstance(value, dict):
        return all(map(valid_text, value)) and all(map(valid_text, value.values()))
    return True


def body(request):
    try:
        data = json.loads(request.body)
        # PostgreSQL JSON fields reject null characters and unpaired surrogates.
        if not valid_text(data):
            return {}
        return data if isinstance(data, dict) else {}
    except (ValueError, UnicodeError, RecursionError, RequestDataTooBig):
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


def allowed(user):
    return user.is_authenticated and (settings.GUESTS or not is_guest(user))


def ensure_user(request, allow_new):
    if allow_new and not request.user.is_authenticated and settings.GUESTS:
        login(request, User.objects.create_user(username=f"guest-{uuid.uuid4().hex}"))
    return allowed(request.user)


def owned(request):
    if not allowed(request.user):
        return Conversation.objects.none()
    return Conversation.objects.filter(owner=request.user)


def projects(request):
    if not allowed(request.user):
        return Project.objects.none()
    return Project.objects.filter(owner=request.user)


class Attachment(BaseModel):
    name: str = Field(min_length=1, max_length=160, pattern=r"(?i)^.+\.(txt|md|csv|tsv|pdf)$")
    text: str = Field(min_length=1, max_length=40000)
