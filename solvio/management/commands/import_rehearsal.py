"""Operator-only import of a single synthetic result from a trusted local test run."""

import uuid

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from PIL import Image

from deploy.nextflow.results import read_result
from solvio import artifacts, recovered
from solvio.access import is_guest, projects_for, role_for
from solvio.audit import record
from solvio.db_scope import bind_workspace
from solvio.models import Lab


def destination(user_id, lab_id, project_id):
    user = User.objects.filter(pk=user_id, is_active=True).first()
    denied = CommandError("This account cannot save results to the requested project.")
    if not user or is_guest(user):
        raise denied
    bind_workspace(user.pk, lab_id)
    lab = None
    if lab_id is not None:
        lab = Lab.objects.select_for_update().filter(pk=lab_id).first()
        if not lab or role_for(lab, user.pk) not in {"owner", "editor"}:
            raise denied
    project = projects_for(user, lab).select_for_update().filter(pk=project_id).first()
    if not project:
        raise denied
    return user, lab, project


class Command(BaseCommand):
    help = "Save a verified synthetic host restart result to a development project."

    def add_arguments(self, parser):
        parser.add_argument("run", help="Run directory name under output/nextflow")
        parser.add_argument(
            "--manifest-sha256", required=True, help="Digest from trusted run output"
        )
        parser.add_argument("--user", required=True, help="Active project writer's username")
        parser.add_argument("--project", type=uuid.UUID, required=True)
        parser.add_argument("--lab", type=uuid.UUID, help="Required for a lab project")

    def handle(self, *args, **options):
        if settings.PRODUCTION:
            raise CommandError("Synthetic rehearsal imports are disabled in production.")
        user_id = User.objects.filter(username=options["user"]).values_list("pk", flat=True).first()
        target = (user_id, options["lab"], options["project"])
        with transaction.atomic():
            destination(*target)
        try:
            report, png = read_result(
                settings.ROOT / "output" / "nextflow", options["run"], options["manifest_sha256"]
            )
            # Recheck the same account and workspace after file verification, under the write lock.
            with transaction.atomic():
                user, lab, project = destination(*target)
                item = recovered.build(project, report, png, options["manifest_sha256"])
                if project.artifacts.filter(pk=item.pk).exists():
                    raise CommandError("This run is already saved in the project.")
                if project.artifacts.count() >= artifacts.MAX_VERSIONS:
                    raise CommandError("The project has reached its saved analysis limit.")
                item.save(force_insert=True)
                record(
                    lab, user, "Rehearsal imported", project=str(project.pk), artifact=str(item.pk)
                )
        except (
            ValueError,
            OSError,
            KeyError,
            IndexError,
            TypeError,
            RecursionError,
            SyntaxError,
            Image.DecompressionBombError,
        ) as exc:
            raise CommandError(
                "Check the host restart result and trusted manifest digest."
            ) from exc
        self.stdout.write(f"Saved synthetic result {item.pk} in project {project.pk}")
