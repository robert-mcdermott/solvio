from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from solvio.models import OIDCIdentity
from solvio.oidc_config import valid_subject
from solvio.provision import provision


class Command(BaseCommand):
    help = "Create or explicitly link one Solvio account to a configured OIDC issuer and subject."

    def add_arguments(self, parser):
        parser.add_argument("provider")
        parser.add_argument("username")
        parser.add_argument("subject")
        parser.add_argument(
            "--link-existing",
            action="store_true",
            help="Link an existing active account, preserving its password and projects.",
        )

    def handle(self, *args, **options):
        cfg = settings.OIDC_PROVIDERS.get(options["provider"])
        if not cfg or not valid_subject(options["subject"]):
            raise CommandError("Choose a configured provider ID and a valid OpenID subject.")
        name = provision(
            options["username"],
            options["link_existing"],
            OIDCIdentity,
            issuer=cfg.issuer,
            subject=options["subject"],
        )
        self.stdout.write(self.style.SUCCESS(f"Linked {name} to {cfg.label}."))
