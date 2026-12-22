"""Stream one verified version from the private socket to an isolated Podman reader."""

import hashlib
import json

from fastapi import HTTPException, Request

from .library_contract import ERRORS, Environment, Plan, Report, Result
from .podman_limits import LIMITS
from .podman_runner import Runner


class LibraryRunner(Runner):
    mode = "library"
    probe_action = "library-probe"
    limits = ["--timeout=90" if flag.startswith("--timeout=") else flag for flag in LIMITS]
    command_timeout = 95


async def input_stream(request, plan):
    yield plan.model_dump_json().encode() + b"\n"
    digest = hashlib.sha256()
    length = 0
    async for chunk in request.stream():
        length += len(chunk)
        if length > plan.size:
            raise HTTPException(413)
        digest.update(chunk)
        yield chunk
    if length != plan.size or digest.hexdigest() != plan.sha256:
        raise HTTPException(400)


def add_reader(app, inspector):
    @app.post("/library")
    async def read(request: Request):
        if inspector.guard.locked():
            raise HTTPException(429)
        async with inspector.guard:
            try:
                plan = Plan.model_validate_json(request.headers.get("x-solvio-plan", ""))
            except ValueError:
                raise HTTPException(400) from None
            if request.headers.get("content-length") != str(plan.size):
                raise HTTPException(400)
            reader = LibraryRunner(inspector.connection, inspector.image)
            try:
                environment = Environment.model_validate_json(await reader.container())
                environment.verify()
            except (OSError, ValueError, RuntimeError):
                raise HTTPException(409) from None
            try:
                raw = json.loads(await reader.container(input_stream(request, plan)))
                if (
                    isinstance(raw, dict)
                    and isinstance(raw.get("error"), str)
                    and raw["error"] in ERRORS
                ):
                    raise HTTPException(422, detail=raw["error"])
                result = Result.model_validate(raw)
                result.verify(plan)
                return Report(result=result, image=reader.image, environment=environment)
            except (OSError, ValueError, RuntimeError):
                raise HTTPException(502) from None
