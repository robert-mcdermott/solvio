"""Register and revoke standalone Solvio installations without exposing credentials in logs."""

import json
import os
import re
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from solvio.compute_backend import PolicyError
from solvio.models import ComputeAgent, Lab
from solvio.visit_contract import digest
from solvio.worker_pool import load


class Command(BaseCommand):
    help = "List, register or revoke a standalone worker for the configured lab."

    def add_arguments(self, p):
        p.add_argument("action", choices=["list", "register", "revoke"])
        p.add_argument("--name")
        p.add_argument("--image")
        p.add_argument("--server")
        p.add_argument("--engine", choices=["docker", "podman"], default="podman")
        p.add_argument("--gpu", type=int)
        p.add_argument("--code-image", help="Also allow generated programs, using this image")
        p.add_argument("--output", type=Path)

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            cfg = load(settings.WORKER_CONFIG)
        except PolicyError as exc:
            raise CommandError(str(exc)) from None
        lab = Lab.objects.select_for_update().filter(pk=cfg.lab).first()
        if not lab or cfg.lab not in settings.COMPUTE_LABS:
            raise CommandError("Enable the configured lab before enrolling workers.")
        agents = ComputeAgent.objects.filter(lab=lab)
        if options["action"] == "list":
            for agent in agents.order_by("alias"):
                status = (
                    "revoked"
                    if not agent.enabled
                    else "offline"
                    if not agent.seen or (timezone.now() - agent.seen).total_seconds() > 20
                    else "online"
                )
                self.stdout.write(
                    f"{agent.alias} · {status} · {agent.phase if agent.run_id or agent.code_run_id else 'idle'} · {'GPU enabled' if agent.gpu else 'CPU'}"
                )
            return
        name = options["name"] or ""
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}", name):
            raise CommandError("Provide a worker alias with --name.")
        if options["action"] == "revoke":
            if not agents.filter(alias=name, enabled=True).update(enabled=False):
                raise CommandError("No enabled worker has that name.")
            self.stdout.write("Credential revoked. An accepted container can finish locally.")
            return
        if agents.filter(alias=name).exists():
            raise CommandError("Choose an unused worker alias.")
        server = (options["server"] or "").rstrip("/")
        url = urlsplit(server)
        if (
            not url.hostname
            or url.username is not None
            or url.path
            or url.query
            or url.fragment
            or (
                url.scheme != "https"
                and not (
                    not settings.PRODUCTION
                    and url.scheme == "http"
                    and url.hostname in ("127.0.0.1", "::1")
                )
            )
        ):
            raise CommandError("Provide the HTTPS Solvio origin with --server.")
        image = options["image"]
        gpu = options["gpu"]
        target = options["output"]
        if image not in cfg.images or not target or (gpu is not None and not 0 <= gpu < 64):
            raise CommandError(
                "Provide an approved image ID, a new output file and an optional GPU index."
            )
        code = options["code_image"]
        if code and code not in cfg.code_images:
            raise CommandError("Approve the generated code image in the worker policy first.")
        token = secrets.token_hex(32)
        agents.create(
            lab=lab, alias=name, image=image, gpu=gpu is not None, token_hash=digest(token)
        )
        try:
            with os.fdopen(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
                os.fchmod(f.fileno(), 0o600)
                body = dict(
                    server=server, engine=options["engine"], token=token, image=image, gpu=gpu
                )
                if code:
                    # The node's owner can lower or raise these in the private file.
                    body["code"] = dict(image=code, cpus=4, memoryMB=8192, seconds=600)
                json.dump(body, f)
        except OSError:
            raise CommandError(
                "Cannot create the new private agent file. Enrollment rolled back."
            ) from None
        self.stdout.write(f"Registered {name}. Keep the agent file private.")
