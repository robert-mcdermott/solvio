"""Keep concurrent worker tasks and their child HTTP requests in the correct lab."""

from collections.abc import Awaitable, Callable
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from django.conf import settings


class AccessChanged(Exception):
    pass


@dataclass(frozen=True)
class RunAccess:
    services: dict[str, str]
    review: frozenset[str]
    recheck: Callable[[], Awaitable[bool]]
    reserve: Callable[[str], Awaitable[None]]


_current = ContextVar[RunAccess | None]("run_access", default=None)


@contextmanager
def run_access(services, review, recheck, reserve):
    token = _current.set(RunAccess(services, review, recheck, reserve))
    try:
        yield
    finally:
        _current.reset(token)


def services():
    access = _current.get()
    return access.services if access else settings.SEARCH_SERVICES


def required_reviews(sources):
    access = _current.get()
    return [name for name in sources if access and name in access.review]


async def before_request(request=None):
    """HTTPX request hook, also called before invoking the Bedrock SDK."""
    access = _current.get()
    if access and not await access.recheck():
        raise AccessChanged


async def before_inference(stage):
    access = _current.get()
    if access:
        await access.reserve(stage)
