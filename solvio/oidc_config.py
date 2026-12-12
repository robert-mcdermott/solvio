"""Deployment-controlled OpenID Connect providers. No discovery during startup."""

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured


@dataclass(frozen=True)
class Provider:
    label: str
    issuer: str
    client_id: str
    client_secret: str = field(repr=False)
    redirect_uri: str
    origins: frozenset[str]


def valid_subject(value):
    return (
        isinstance(value, str)
        and bool(re.fullmatch(r"[ -~]{1,255}", value))
        and bool(value.strip())
    )


def origin(uri, *, loopback=False):
    """Validate a configured URL or discovery endpoint before using it."""
    if (
        not isinstance(uri, str)
        or not uri.isascii()
        or not uri.isprintable()
        or any(c in uri for c in " ?#\\")
    ):
        raise ValueError
    parts = urlsplit(uri)
    if (
        not parts.hostname
        or parts.username is not None
        or "%" in parts.netloc
        or parts.port == 0
        or parts.netloc.endswith(":")
        or any(segment in (".", "..") for segment in parts.path.split("/"))
        or not (
            parts.scheme == "https"
            or (
                loopback
                and parts.scheme == "http"
                and parts.hostname in {"localhost", "127.0.0.1", "::1"}
            )
        )
    ):
        raise ValueError
    return f"{parts.scheme}://{parts.netloc.lower()}"


def load_providers(env, production, entra=None):
    filename = env.get("SOLVIO_OIDC_PROVIDERS_FILE")
    if not filename:
        return {}
    providers = {}
    issuers = {entra.issuer} if entra else set()
    labels = {"microsoft"} if entra else set()
    site = origin(entra.redirect_uri, loopback=not production) if entra else None
    try:
        data = tomllib.loads(Path(filename).read_text(encoding="utf-8"))
        if (
            set(data) != {"providers"}
            or not isinstance(data["providers"], dict)
            or not data["providers"]
        ):
            raise ValueError
        for key, row in data["providers"].items():
            if key == "entra" or not re.fullmatch("[a-z][a-z0-9_-]{0,31}", key):
                raise ValueError
            if not isinstance(row, dict) or set(row) - {
                "label",
                "issuer",
                "client_id",
                "client_secret_env",
                "redirect_uri",
                "endpoint_origins",
            }:
                raise ValueError
            issuer = row["issuer"]
            origins = {origin(issuer)}
            extra = row.get("endpoint_origins", [])
            if not isinstance(extra, list):
                raise ValueError
            for url in extra:
                if origin(url) != url:
                    raise ValueError
                origins.add(url)
            redirect = row["redirect_uri"]
            base = origin(redirect, loopback=not production)
            label = row["label"].strip()
            client = row["client_id"]
            secret_name = row["client_secret_env"]
            if (
                not re.fullmatch("[A-Z_][A-Z_0-9]*", secret_name)
                or not env[secret_name].strip()
                or not label.isprintable()
                or not 1 <= len(label) <= 48
                or label.casefold() in labels
                or not isinstance(client, str)
                or not client.strip()
                or not client.isprintable()
                or len(issuer) > 512
                or issuer in issuers
                or (site and base != site)
                or urlsplit(redirect).path != f"/api/auth/{key}/callback"
            ):
                raise ValueError
            site = base
            labels.add(label.casefold())
            issuers.add(issuer)
            providers[key] = Provider(
                label, issuer, client, env[secret_name], redirect, frozenset(origins)
            )
    except (OSError, KeyError, TypeError, AttributeError, ValueError):
        raise ImproperlyConfigured(
            "Invalid OIDC provider file. Check provider IDs, issuers, labels, endpoints, callbacks and secret environment variables."
        ) from None
    return providers
