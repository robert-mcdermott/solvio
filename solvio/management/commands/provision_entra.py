from uuid import UUID

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from solvio.models import EntraIdentity
from solvio.provision import provision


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
        oid = options["object_id"]
        if not oid.int:
            raise CommandError("Choose a valid directory object ID.")
        name = provision(
            options["username"],
            options["link_existing"],
            EntraIdentity,
            tenant_id=cfg.tenant_id,
            object_id=oid,
        )
        self.stdout.write(self.style.SUCCESS(f"Linked {name} to the configured Entra tenant."))
