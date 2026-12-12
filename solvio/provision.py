"""Atomic provisioning shared by federated identity commands."""

import re

from django.contrib.auth.models import User
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction


def provision(username, link_existing, model, **identity):
    name = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,39}", name) or name.startswith("guest-"):
        raise CommandError("Choose a valid Solvio username.")
    try:
        with transaction.atomic():
            if link_existing:
                user = (
                    User.objects.select_for_update().filter(username=name, is_active=True).first()
                )
                if not user:
                    raise CommandError("No active account with that username.")
            else:
                user = User.objects.create_user(username=name)
            model.objects.create(user=user, **identity)
    except IntegrityError as exc:
        raise CommandError(
            "Account or identity already exists. Verify the account before linking."
        ) from exc
    return name
