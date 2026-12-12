"""Small per-route snapshots from explicit operator checks, never from user activity."""

from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

from django.conf import settings
from pydantic import Field

from .search_http import route_for
from .sources import TOOLS
from .tool_registry import Contract


class Snapshot(Contract):
    status: Literal["ok", "timeout", "rate_limited", "unavailable", "invalid_response"]
    checkedAt: datetime
    lastSuccess: datetime | None
    elapsedMs: int = Field(ge=0)


def path_for(name, service):
    route = route_for(name, service)
    key = sha256(repr((TOOLS[name], service, route)).encode()).hexdigest()
    return settings.LOCAL / f"health-{key}.json"


def latest(name, service):
    try:
        with path_for(name, service).open("rb") as file:
            return Snapshot.model_validate_json(file.read(1024)).model_dump(mode="json")
    except (OSError, ValueError):
        return None


def remember(name, service, status, elapsed):
    path = path_for(name, service)
    now = datetime.now(UTC)
    previous = (latest(name, service) or {}).get("lastSuccess")
    result = Snapshot(
        status=status,
        elapsedMs=elapsed,
        checkedAt=now,
        lastSuccess=now
        if status == "ok"
        else (datetime.fromisoformat(previous) if previous else None),
    )
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(result.model_dump_json().encode())
    Path(tmp.name).replace(path)
    return result.model_dump(mode="json")
