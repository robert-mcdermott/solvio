import re
from uuid import UUID

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from solvio.models import EntraIdentity


class Command(BaseCommand):
    help = "Provision a researcher for the configured Entra tenant without setting a password."

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("object_id", type=UUID)
        parser.add_argument(
            "--link-existing",
            action="store_true",
            help="Explicitly link an existing Solvio account, retaining its password and projects.",
        )

    def handle(self, *args, **options):
        cfg = settings.ENTRA
        if not cfg:
            raise CommandError("Enable and configure Entra sign-in before provisioning accounts.")
        name = options["username"].strip().lower()
        oid = options["object_id"]
        if (
            not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,39}", name)
            or name.startswith("guest-")
            or not oid.int
        ):
            raise CommandError("Use a valid Solvio username and directory object ID.")
        try:
            with transaction.atomic():
                if options["link_existing"]:
                    user = (
                        User.objects.select_for_update()
                        .filter(username=name, is_active=True)
                        .first()
                    )
                    if not user:
                        raise CommandError("No active account with that username.")
                else:
                    user = User.objects.create_user(username=name)
                EntraIdentity.objects.create(user=user, tenant_id=cfg.tenant_id, object_id=oid)
        except IntegrityError as exc:
            raise CommandError(
                "Account or directory identity already exists. Verify the account before linking."
            ) from exc
        self.stdout.write(self.style.SUCCESS(f"Linked {name} to the configured Entra tenant."))
